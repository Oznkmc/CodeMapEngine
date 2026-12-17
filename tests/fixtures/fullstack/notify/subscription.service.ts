import { Injectable } from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { Repository } from 'typeorm';
import { Subscription } from './subscription.entity';

@Injectable()
export class SubscriptionService {
  constructor(@InjectRepository(Subscription) private readonly repo: Repository<Subscription>) {}

  subscribe(email: string) {
    return this.repo.save({ email, channel: 'mail' });
  }

  active() {
    return this.repo.find({ where: { channel: 'mail' } });
  }
}
